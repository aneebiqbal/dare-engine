"""Write the campaign supplement into each flagship idea.

Everything here is preparation copy, stored in fields the app already has:
``platform_drafts`` for the per-platform posts and ``production_notes`` for the
production/caption/community supplement. Nothing is published.

Dry run by default; --apply writes.
"""
from __future__ import annotations

import argparse
import json

from app import db

EMAIL = "aneeb@bpulse.dev"
CHANNEL_ID = "f1977dbc-67cc-4dca-8a55-9af3fd5cb583"
REPO = "https://github.com/aneebiqbal/dare-engine"
PRODUCT = "https://clipdesk.bpulse.dev"
CTA = (
    "If you want to try the same experiment, Clipdesk is open source. You can "
    "find the code and setup instructions on GitHub. If the project is useful "
    "to you, a star helps other creators discover it."
)

VIDEO1 = {
    "id": "39c3bef4-2e44-4bda-a6c3-e30fdb7511f4",
    "title": "I Let an AI Decide My Next Video",
    "hook": (
        "I built an AI that is supposed to tell me exactly what video to make "
        "next. Today, I am giving it control of a brand-new channel to see "
        "whether its ideas are actually worth filming."
    ),
    "short_hook": "I let an AI pick my next video",
    "one_line": (
        "An AI researched a brand-new channel, rejected its own weak ideas, "
        "picked a winner and wrote the complete script. I filmed all of it."
    ),
    "description": (
        "I gave an AI control of a brand-new channel.\n\n"
        "It researched what the channel should make, invented private "
        "candidates, rejected the weak ones, selected its strongest "
        "opportunity and wrote the complete script. Then I filmed the result, "
        "including the ideas it threw away.\n\n"
        "What you will see:\n"
        "- the research sweep and the candidates that failed the gates\n"
        "- the concept the Brain chose, and why\n"
        "- the complete script and production directions\n"
        "- a recorded portion of the resulting video\n"
        "- an honest verdict on whether an AI can be a useful creative "
        "director\n\n"
        "Clipdesk is open source (MIT) and runs its models on your own Mac:\n"
        f"{REPO}\n\n{CTA}"
    ),
    "shorts_desc": (
        "It researched a brand-new channel, killed its own weak ideas, chose "
        "one and wrote the whole script. I filmed all of it, including the "
        "rejects.\n\n#Clipdesk #OpenSource #AICreator #YouTubeCreator"
    ),
    "x": (
        "I let an AI decide my next video.\n\n"
        "It researched a brand-new channel, rejected its own weak ideas, "
        "picked a winner and wrote the complete script. I filmed all of it, "
        "including the ideas it threw away.\n\n"
        "Full experiment: [video link]\n"
        f"Open source: {REPO}"
    ),
    "linkedin": (
        "I let an AI decide my next video.\n\n"
        "Not write a draft. Decide. I gave it a brand-new channel and "
        "minimal preferences, then filmed what happened: it researched the "
        "space, generated private candidates, rejected the weak concepts, "
        "selected one and wrote the full script and production directions.\n\n"
        "The interesting part is not that it produced words. It is that the "
        "decision chain is inspectable: you can see the ideas it rejected and "
        "the evidence behind the one it kept. That is the difference between "
        "an AI that writes and an AI you can actually direct.\n\n"
        "Clipdesk is open source, MIT, and runs its models on your own "
        "machine. Early beta, honestly labelled. If you build with local "
        "models, I would like your criticism of the research-to-concept step."
    ),
    "reddit": {
        "title": (
            "I let an AI decide my next video: it researched a new channel, "
            "killed its own weak ideas and scripted the winner (open source)"
        ),
        "body": (
            "I make videos and kept losing afternoons to the same question: "
            "what should I film? So I tested the blunt version: give an AI a "
            "brand-new channel and let it decide.\n\n"
            "It researched the space with public sources, generated private "
            "candidates, rejected the ones that failed its own gates, picked "
            "the strongest opportunity and wrote the complete script with "
            "scene directions. I filmed the whole workflow, including the "
            "rejected ideas and the final verdict.\n\n"
            "The tool is Clipdesk: open source (MIT), FastAPI + Postgres + "
            "Next.js, models run on your own Apple Silicon Mac through "
            "Ollama/MLX. Keyless research works with no API keys; YouTube "
            "discovery needs your own free Data API key. Early beta: Shorts "
            "cutting is a preview, no Windows build yet, and nothing predicts "
            "views.\n\n"
            f"Code: {REPO}\n"
            "Happy to answer questions about the research and the failures."
        ),
    },
    "hackernews": {
        "title": (
            "Show HN: Clipdesk – an open-source creative brain that decides "
            "what video to make next"
        ),
        "body": (
            "Hi HN. Clipdesk is a self-hosted tool for people who make videos "
            "and spend more time deciding what to make than making it.\n\n"
            "You describe a channel and a topic. It researches public sources "
            "with a video-first bias (YouTube metadata through your own Data "
            "API key, plus StackExchange, GitHub, GDELT, RSS and a "
            "self-hosted SearXNG gateway that need no keys), clusters what "
            "audiences are asking, invents four to six original concepts, "
            "rejects the weak ones with a deterministic critic, and writes a "
            "scene-by-scene script for the concept you pick. Facts are checked "
            "against the stored evidence, and it exports a production PDF, "
            "shot list, teleprompter and Shorts briefs.\n\n"
            "This week I pointed it at a brand-new channel and let it decide "
            "the whole next video. The video shows the rejected candidates "
            "and the verdict, not just the polished result.\n\n"
            "The models run on your own Mac through Ollama or MLX. Measured "
            "on an M3 Max with a 27B model: about 3.4 minutes to a first idea "
            "and about 8.5 minutes to a complete script. Slow, and I would "
            "rather say so.\n\n"
            "Rough edges: unsigned macOS app, no Windows build, Shorts cutter "
            "is a preview, and no YouTube OAuth, so it learns from what you "
            "approve and reject rather than private analytics. It never "
            "invents CTR or retention.\n\n"
            "Stack: FastAPI, PostgreSQL (job queue as a table with leases and "
            "heartbeats), Next.js, Tauri. MIT.\n\n"
            "I would most like feedback on the research-to-concept step: "
            "where the evidence is thin, and where the critic is too strict "
            "or too lenient."
        ),
    },
}

VIDEO2 = {
    "id": "c8b65bce-2bed-4d89-add2-a40c9e159725",
    "title": "I Made an AI Watch My Most Boring Gameplay Ever",
    "hook": (
        "Somewhere inside this ridiculously long recording is a genuinely "
        "funny moment. I don't know where it is, and I really don't want to "
        "watch the entire thing again."
    ),
    "short_hook": "I made an AI watch my boring gameplay",
    "one_line": (
        "Hours of flat gameplay went in; an AI found the moments worth "
        "clipping. Then I compared its picks with mine."
    ),
    "description": (
        "Somewhere inside this ridiculously long recording is a genuinely "
        "funny moment. I do not know where it is, and I really do not want "
        "to watch the entire thing again.\n\n"
        "So I handed hours of flat, unedited gameplay to an AI. It "
        "transcribed the recording, scored moments and proposed Shorts. Then "
        "I compared its picks with the moments I would have chosen myself, "
        "and rendered both sets as real vertical clips with captions.\n\n"
        "What you will see:\n"
        "- the upload and how the AI reads a long recording\n"
        "- its chosen moments, in order\n"
        "- a side-by-side comparison with my manual picks\n"
        "- the finished vertical Shorts\n"
        "- the misses, because they are the honest part\n\n"
        "Clipdesk is open source and runs locally on your machine:\n"
        f"{REPO}\n\n"
        "Shorts extraction is a preview feature. No views were predicted or "
        "promised.\n\n"
        f"{CTA}"
    ),
    "shorts_desc": (
        "Hours of boring gameplay, one AI, zero re-watching. It found the "
        "moments and I argued with it.\n\n"
        "#Clipdesk #GameClips #Shorts #OpenSource #LocalAI"
    ),
    "x": (
        "I made an AI watch my most boring gameplay ever.\n\n"
        "It transcribed hours of footage, found the funny moments and cut "
        "Shorts. Then I compared its picks with mine, including every miss.\n\n"
        "Full experiment: [video link]\n"
        f"Open source: {REPO}"
    ),
    "linkedin": (
        "I made an AI watch my most boring gameplay.\n\n"
        "Not a highlight reel promise. I had hours of flat recordings I would "
        "never re-watch, so I asked a local AI to transcribe, score moments "
        "and propose Shorts. Then I did the human version and compared.\n\n"
        "The interesting result is the disagreement: some of its picks were "
        "better than mine, some were hopeless, and the misses are more "
        "informative than the hits. The video keeps them in.\n\n"
        "This is the honest state of local creative AI: useful, weird, and "
        "nowhere near magic. Clipdesk is open source (MIT); Shorts cutting is "
        "preview quality and labelled as such."
    ),
    "reddit": {
        "title": (
            "I made an AI watch hours of my boring gameplay so I didn't have "
            "to (open source, results inside)"
        ),
        "body": (
            "I had a long, flat gameplay recording I never wanted to sit "
            "through again. So I gave it to Clipdesk: transcription, moment "
            "scoring and Short proposals, all running locally through "
            "Ollama/MLX.\n\n"
            "Then I picked moments manually and compared the two sets, and "
            "rendered both as vertical clips with captions. The video shows "
            "the hits, the misses and where the machine was oddly better than "
            "me.\n\n"
            "Clipdesk is open source (MIT): FastAPI, Postgres, Next.js. "
            "Keyless research works with no keys; YouTube discovery needs "
            "your own free Data API key. Shorts extraction is preview, there "
            "is no Windows build, and it never promises views.\n\n"
            f"Code: {REPO}"
        ),
    },
    "hackernews": None,
}

VIDEO3 = {
    "id": "c11ea35b-e59c-4800-87b7-17ad8a655bf3",
    "title": "I Replaced My Entire Creator Tool Stack With One Open-Source AI",
    "hook": (
        "Creating one YouTube video can mean opening five different tools, "
        "paying multiple subscriptions and spending hours deciding what to "
        "make. I wanted to see how much of that I could replace with software "
        "running on my own computer."
    ),
    "short_hook": "One open-source AI vs my paid tool stack",
    "one_line": (
        "Every task behind one video, done twice: paid tools versus one "
        "open-source local stack. Failures included."
    ),
    "description": (
        "Creating one YouTube video can mean opening five different tools, "
        "paying multiple subscriptions and spending hours deciding what to "
        "make. I wanted to see how much of that I could replace with software "
        "running on my own computer.\n\n"
        "I performed the real tasks behind one video twice: once with the "
        "usual paid and subscription tools, once with Clipdesk's open-source, "
        "local-first stack. Timer and cost ledger stayed on screen, and the "
        "failures stayed in the edit.\n\n"
        "The scorecard covers time, money, output quality, convenience and "
        "limitations — including the tasks the open-source stack could not "
        "replace.\n\n"
        f"{REPO}\n\n{CTA}"
    ),
    "shorts_desc": (
        "Five paid tools versus one open-source local AI. Same video tasks, "
        "timer running, failures kept in.\n\n"
        "#Clipdesk #OpenSource #CreatorTools #LocalAI #SubscriptionFatigue"
    ),
    "x": (
        "I replaced my entire creator tool stack with one open-source AI.\n\n"
        "Same video tasks, twice: paid subscriptions versus local models on "
        "my own machine. Timer on screen, failures in the edit, and an honest "
        "loss column.\n\n"
        f"Full experiment: [video link]\n{REPO}"
    ),
    "linkedin": (
        "I replaced my entire creator tool stack with one open-source AI.\n\n"
        "Research, idea, script, captions, Shorts: the same tasks twice, once "
        "with the paid subscriptions I already had and once with Clipdesk "
        "running local models on my own machine.\n\n"
        "The honest scorecard is the point. Time, money, quality, convenience "
        "and limitations — including the jobs the open-source stack could not "
        "do yet. It is not a victory lap; it is a measurement.\n\n"
        "Why it matters beyond one video: the subscription stack keeps "
        "growing, while local models are finally good enough to put on a "
        "clock. Clipdesk is MIT-licensed and early-beta, with preview labels "
        "on everything unfinished."
    ),
    "reddit": {
        "title": (
            "I replaced my paid creator stack with one open-source local AI "
            "for a whole video (honest scorecard inside)"
        ),
        "body": (
            "One YouTube video usually means research, an idea, a script, "
            "captions and a Short — often across several paid tools. I ran "
            "every task twice: once with the usual subscriptions, once with "
            "Clipdesk, an open-source local-first stack that runs models on "
            "your own Mac through Ollama/MLX.\n\n"
            "Timer and cost ledger on screen; failures and workarounds kept "
            "in the edit. The scorecard covers time, money, output quality, "
            "convenience and limitations, including where paid tools still "
            "win.\n\n"
            "Clipdesk is MIT-licensed: FastAPI, Postgres, Next.js. Keyless "
            "research works with no API keys; YouTube discovery needs your own "
            "free Data API key. Early beta, no Windows build, Shorts is "
            "preview, and it never predicts views.\n\n"
            f"Code: {REPO}"
        ),
    },
    "hackernews": None,
}

VIDEOS = [VIDEO1, VIDEO2, VIDEO3]

README_DEMO = """## Try the flagship experiments

Three prepared experiments show the current capabilities end to end. Each one
has a complete script, production directions, a teleprompter and a PDF
production book inside the app.

1. **I Let an AI Decide My Next Video** – a brand-new channel is handed to the
   Brain: research, private candidates, rejection of weak ideas, selection and
   a complete script.
2. **I Made an AI Watch My Most Boring Gameplay Ever** – hours of unedited
   gameplay in, AI-selected Shorts out, compared against manual picks.
3. **I Replaced My Entire Creator Tool Stack With One Open-Source AI** – the
   same creator tasks twice, paid stack versus local-only, failures included.

Open an idea, approve the script and download the production PDF or open the
teleprompter. Everything is labelled honestly: research, ideas and scripts are
available today; Shorts cutting is a preview; Windows is not built.
"""

RELEASE_POST = """### Clipdesk campaign release notes (draft)

Prepared alongside the flagship videos. Nothing here is published.

- Three flagship experiments prepared end to end in the app: autonomous
  channel decision, boring-footage Shorts rescue, and the open-source
  tool-stack replacement test.
- Every video ships with a complete scene-by-scene script, claim review,
  production PDF, shot list, teleprompter and Shorts briefs.
- Honest status: early beta; Shorts preview; no Windows build; no view,
  CTR or revenue predictions.

Links: repository, landing page, and the three video pages.
"""


def platform_drafts(video: dict) -> dict:
    base = {
        "youtube_long": {"title": video["title"], "description": video["description"]},
        "youtube_shorts": {
            "title": video["short_hook"],
            "description": video["shorts_desc"],
        },
        "tiktok": {
            "title": video["short_hook"],
            "description": video["shorts_desc"],
        },
        "instagram_reels": {
            "title": video["short_hook"],
            "description": video["shorts_desc"],
        },
        "x": {"title": "post", "description": video["x"]},
        "linkedin": {"title": "founder post", "description": video["linkedin"]},
        "reddit_selfhosted": {
            "title": video["reddit"]["title"],
            "description": video["reddit"]["body"],
        },
        "hackernews": (
            {"title": video["hackernews"]["title"],
             "description": video["hackernews"]["body"]}
            if video.get("hackernews") else None
        ),
    }
    return {k: v for k, v in base.items() if v}


NOTES = """CAMPAIGN PRODUCTION SUPPLEMENT (human-authored; generated artifacts stay untouched)

Experiment: {title}
Working hook: {hook}
Status: proposed experiment — narration is conditional until the real outcome is recorded.

THUMBNAIL CONCEPTS (3)
1. Cold-open frame: the creator half-lit at the desk, one screen glowing, big honest caption "{short_hook}".
2. Result frame: the actual on-screen result (AI-chosen concept, AI-picked clip, or scorecard) filling 60% of the frame, creator reacting at the edge.
3. Split frame: paid stack on the left, open-source stack on the right, one lime highlighter marking the difference.

CAMERA AND FACE-CAMERA
- Main: locked-off 4K/1080p face-camera, eye line just above lens, soft key from screen side.
- Screen capture: clean desktop, 2x scale, hidden dock/notifications, cursor highlighted; no personal tabs or files visible.
- Cutaways: hands on keyboard/mouse, notebook sketches, timer/cost ledger on a second monitor.
- Retake the cold open last, after the real result exists, so the reaction is genuine.

MOTION GRAPHICS AND SOUND
- Type: Geist / Bricolage Grotesque; one lime #D4FF45 highlighter block per frame on graphite #151515; porcelain #F5F2EA body text. No gradients, no glow, no bounce loops.
- Motion: cubic-bezier(0.16, 1, 0.3, 1); caption groups pop scale .96 -> 1 over 420ms; scene changes wipe 420ms.
- Sound: original or licensed/royalty-free only. UI ticks for reveals, room tone under narration, no copyrighted commercial tracks. Music bed ducks 12dB under speech.

CAPTIONS (vertical and long-form)
- 2-5 words per group, one thought per group, emphasis word carried on a lime block behind graphite text.
- Keep caption blocks inside the central safe area (roughly 12%-78% of frame height); no text over faces or UI chrome.
- Word-aligned captions come from the real take; these briefs plan the groups.

SHORT-FORM BRIEFS (filled from the saved Shorts when scripts land)
- See the "Shorts" section of this script version; caption groups, emphasis words, pattern interrupts and CTAs are derived from those spoken lines, not invented.

EXPERIMENT METHODOLOGY (what makes the result honest)
- State the hypothesis before the first attempt.
- Run the task once; do not cherry-pick retakes for the claimed result.
- Record time, cost and failures on screen; keep misses in the edit.
- Conditional narration: before the real outcome, the script says what will be measured; after recording, drop the real numbers into the [RESULT] slots.
- Publish the verdict, including the loss column.

CHAPTERS
- Filled from the final beat timestamps after recording; the production book PDF carries the same structure.

CONVERSION (what a viewer should be able to do next)
- Understand what Clipdesk does, install from source, pair a Mac, create a first video.
- Repository: {repo}
- Product: {product}
- Campaign rule: no fabricated engagement, no purchased stars, no invented metrics.
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    rows = db.read("SELECT id::text FROM users WHERE email = %s", (EMAIL,))
    owner_id = rows[0][0]
    out = []
    for video in VIDEOS:
        row = db.read(
            "SELECT title, hook, platform_drafts::text, production_notes "
            "FROM video_ideas WHERE id = %s AND channel_id = %s",
            (video["id"], CHANNEL_ID))
        if not row:
            out.append({"id": video["id"], "error": "missing"})
            continue
        drafts = platform_drafts(video)
        notes = NOTES.format(title=video["title"], hook=video["hook"],
                             short_hook=video["short_hook"], repo=REPO,
                             product=PRODUCT)
        out.append({
            "id": video["id"],
            "title": video["title"],
            "platforms": sorted(drafts),
            "notes_chars": len(notes),
            "current_title": row[0][0],
        })
        if args.apply:
            with db.session() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE video_ideas SET platform_drafts = %s::jsonb, "
                        "production_notes = %s, updated_at = now() WHERE id = %s",
                        (json.dumps(drafts), notes, video["id"]),
                    )
    print(json.dumps(out, indent=2))
    if not args.apply:
        print("DRY RUN: nothing changed.")
        return
    print(json.dumps({"applied": True, "readme_demo": README_DEMO,
                      "release_post": RELEASE_POST}, indent=2))


if __name__ == "__main__":
    main()
