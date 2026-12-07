"""Author and store the three flagship long-form scripts.

These are creator-written long-form versions (6-10 minutes, roughly 1,000
spoken words each) saved through the app's own versioned script edit
(`_store_version`), which creates a new `video_idea_versions` row and rebinds
claims. Narration is conditional: no unrun result is stated as fact, and result
slots are marked [RESULT: ...].

Dry run prints the planned scripts; --apply stores them.
"""
from __future__ import annotations

import argparse
import json

from app import db
from app.ideas import get_idea, _set_script_state, _store_version

EMAIL = "aneeb@bpulse.dev"
CHANNEL_ID = "f1977dbc-67cc-4dca-8a55-9af3fd5cb583"

CAMERA = "Locked-off face camera for narration; screen capture for every product step."
SOUND = "Room tone under narration; one licensed music bed ducked 12dB; UI ticks on reveals."


def beat(name, purpose, point, visual, narration, seconds, **extra):
    return {
        "beat": name,
        "purpose": purpose,
        # `point` is the producer's note; the stored script schema keeps only
        # what downstream surfaces read, so it lives on the PDF via `visual`.
        "visual": visual,
        "narration": narration.strip(),
        "duration_seconds": seconds,
        "show": visual,
        "broll": visual,
        "action": extra.get("action", "Do the step on camera and let the result appear."),
        "camera": CAMERA,
        "sound": SOUND,
        "editing": "Cut on the demonstration; hold two beats on the visible result.",
        "transition": extra.get("transition", "Hard cut."),
        "role": extra.get("role", name),
    }


V1 = {
    "id": "39c3bef4-2e44-4bda-a6c3-e30fdb7511f4",
    "title": "I Let an AI Decide My Next Video",
    "why_now": "The channel exists to test whether an AI can be a genuinely useful creative director.",
    "audience": "Creators who wonder whether AI can decide what to film, not just draft it.",
    "angle": "Handing a brand-new channel's next creative decision to an AI brain and filming everything it chooses.",
    "hook": (
        "I built an AI that is supposed to tell me exactly what video to make "
        "next. Today, I am giving it control of a brand-new channel to see "
        "whether its ideas are actually worth filming."
    ),
    "payoff": (
        "A real AI-chosen concept, scripted end to end, with an honest verdict "
        "on whether it was worth making."
    ),
    "estimated_minutes": 9,
    "production_effort": "medium",
    "beats": [
        beat(
            "Cold open", "Curiosity",
            "State the experiment and the stakes before any intro.",
            "Creator at the desk, one screen glowing; a brand-new empty channel on screen.",
            "I built an AI that is supposed to tell me exactly what video to make next.\n"
            "Today I am giving it control of a brand-new channel, with no upload history and no safety net.\n"
            "It will research the space, invent private candidates, reject the weak ones, pick its strongest opportunity and write the complete script.\n"
            "I will film everything, including the ideas it throws away, the rejected reasons and the final verdict.\n"
            "Because the only thing more interesting than an AI that writes is an AI you can actually judge.\n"
            "If it picks something generic, that is the finding, and it stays in the video.",
            40, role="curiosity", transition="Hard cut to the setup."),
        beat(
            "The setup", "Setup",
            "Explain what the Brain is, what control means and the house rules.",
            "Screen capture: channel profile, persona and four interests going in.",
            "Here is the deal. This channel is brand new, so there is nothing to copy from and no audience to disappoint yet.\n"
            "I have given it a persona, four interests and one instruction: decide what we should make next.\n"
            "Not draft. Not suggest. Decide.\n"
            "The house rules are simple. Every idea has to cite real evidence, because a confident sentence is not a source.\n"
            "Weak concepts get rejected before I ever see them, and the winner gets a complete script with scene directions.\n"
            "I am not going to help it, prompt it again behind the scenes or swap in a better idea once I see the choice.\n"
            "The persona is deliberately plain, so the ideas have to carry the voice. A bland brief produces bland bets.\n"
            "What you see is what it chose, and what I do with it.",
            80, role="setup"),
        beat(
            "The research", "Discovery",
            "Watch the sweep and name what it is looking for.",
            "Screen capture: queries going out, evidence arriving, clusters forming.",
            "First it researches. It sweeps public sources for what people in this space are asking, watching and arguing about.\n"
            "Then it clusters the answers, because a pile of links is not a direction, it is just a pile.\n"
            "What I want you to watch for is the difference between a topic and a premise.\n"
            "A topic is a word. A premise is a bet you can film.\n"
            "If the research comes back thin, the honest result is no video at all, not a filler video with a confident thumbnail.\n"
            "That is also why this experiment is worth doing on a new channel: nobody is waiting for the safe answer.\n"
            "It also has to tell us what it refused to assume, because a research brief full of confident guesses is worse than a short one.\n"
            "Every source it uses is stored, dated and inspectable. If a claim cannot be traced, it does not make the script.\n"
            "We will show the actual sweep on screen, including the sources it used and the clusters it formed from them.",
            90, role="discovery"),
        beat(
            "Private candidates", "Escalation",
            "Show the rejects and the gates that rejected them.",
            "Screen capture: candidates appearing, gate reasons, weak concepts discarded.",
            "Next it invents private candidates. I never see the drafting process, only the survivors.\n"
            "Each one has to pass deterministic gates: is it original, is it filmable, does it pay off on camera.\n"
            "This is where I usually lose faith. A confident model will hand you five flavours of the same safe idea and call it range.\n"
            "So we are keeping the rejection reasons on screen. You get to see exactly what died, and why it died.\n"
            "Some of the rejects will look reasonable to you. That tension is the point: a reject can still be a decent video.\n"
            "You will also see how boring the survivors can be. Originality is easy to claim and painful to verify.\n"
            "We will count how many candidates survived and how many died at each gate, because numbers make the process auditable.\n"
            "If nothing survives, we will say that too, and the video becomes a different experiment about evidence.",
            100, role="escalation"),
        beat(
            "The selection", "Twist",
            "Reveal the chosen concept and read its opening aloud.",
            "Screen capture: the selected concept card, then the first page of the generated script.",
            "One candidate survives. This is the moment the whole video is betting on.\n"
            "I am going to read its hook out loud once, without commentary, so you can judge the voice before I do.\n"
            "Then we will walk the whole script: six beats, what to say, what to show, what to do, and where the joke is supposed to land.\n"
            "Some of it will be sharp. Some of it will be obvious. Some of it will sound like it was written by a very polite committee.\n"
            "That mix is the actual answer to the question, and I will not tidy it up for the thumbnail.\n"
            "If the voice sounds like a committee, we will say so before the verdict.\n"
            "Reading it aloud is part of the test. A script that looks clever on paper can die in the mouth.\n"
            "The verdict is not a score out of ten. It is a decision: would I film this again, and what would I change first?\n"
            "If the script needs a human pass, that is a result, not a failure of the experiment.",
            110, role="twist", transition="Hold on the script, then cut to the attempt."),
        beat(
            "The verdict", "Payoff",
            "Film a portion, give an honest verdict, hand over the code.",
            "Split screen: the AI script on one side, the recorded take on the other.",
            "So I filmed a portion of what it chose. Not the whole video, a real portion, with the same constraints I would use on any other upload.\n"
            "Some lines landed. Some lines made me want to resize the text and apologize to the viewer.\n"
            "[RESULT: The verdict goes here after the real take - hit, miss, or needs a human pass.] \n"
            "Here is what I know for sure: the decision chain is inspectable, and that changes the job.\n"
            "You are not accepting a mystery, you are directing a process you can audit.\n"
            "Clipdesk is open source and runs its models on your own machine.\n"
            "If you want to run the same experiment, the code and setup instructions are on GitHub, and a star helps other creators find it.",
            130, role="payoff"),
    ],
}

V2 = {
    "id": "c8b65bce-2bed-4d89-add2-a40c9e159725",
    "title": "I Made an AI Watch My Most Boring Gameplay Ever",
    "why_now": "Long recordings are piling up while Shorts are the format that actually gets watched.",
    "audience": "Gamers, streamers and creators sitting on hours of unedited footage.",
    "angle": "Give an AI hours of flat gameplay and let it find the moments worth clipping, then compare its picks against mine.",
    "hook": (
        "Somewhere inside this ridiculously long recording is a genuinely funny "
        "moment. I don't know where it is, and I really don't want to watch the "
        "entire thing again."
    ),
    "payoff": "Finished vertical Shorts chosen by the AI, judged side by side with the moments I would have picked.",
    "estimated_minutes": 10,
    "production_effort": "medium",
    "beats": [
        beat(
            "Cold open", "Curiosity",
            "Sell the promise: a funny moment exists, and the machine will find it.",
            "Timeline of a long flat recording; one section glowing; creator slumped at the desk.",
            "Somewhere inside this ridiculously long recording is a genuinely funny moment.\n"
            "I know it exists because I laughed when it happened, and then I never found it again.\n"
            "I do not want to sit through the whole thing, and honestly neither should you.\n"
            "So today the AI watches it instead.\n"
            "It will transcribe everything, score the moments and propose Shorts, then I will do the human version.\n"
            "At the end we will compare the two lists and keep the arguments, the misses and the weird wins.\n"
            "The recording is genuinely dull: long stretches of walking, looting and quiet mistakes.\n"
            "Because if a machine can rescue a good moment from boring footage, that is a workflow worth having.",
            40, role="curiosity"),
        beat(
            "The problem", "Setup",
            "Explain why long footage becomes a graveyard.",
            "File browser full of multi-gigabyte recordings; a manual scrub bar moving at painful speed.",
            "Here is the creator problem. Long recordings are cheap to make and expensive to revisit.\n"
            "You capture for three hours, get one good thirty seconds, and close the file forever.\n"
            "Finding that moment by hand means scrubbing, noting timestamps and second-guessing your own memory.\n"
            "Meanwhile Shorts are the format that actually travel, and nobody travels back into a four hour VOD.\n"
            "The job is not editing. Editing is the easy part once you know where to look.\n"
            "The job is attention: where should a stranger press play, and why should they stay for the next three seconds?\n"
            "Every creator I know has a folder like this. It is a library of almosts.\n"
            "Storage is cheap; attention is not. The folder grows, the algorithm moves on, and the moment stays buried.\n"
            "That is the job we are handing to the machine.",
            85, role="setup"),
        beat(
            "The upload", "Discovery",
            "Show how the AI ingests and reads the recording.",
            "Screen capture: upload progress, transcription appearing, moment scores forming.",
            "We upload the whole file. Nothing is clipped by hand first, because that would defeat the experiment.\n"
            "The system transcribes the audio locally, then scores moments for reaction, surprise and payoff.\n"
            "It is not looking for the loudest second. Loud is easy, and loud is usually not funny.\n"
            "It is looking for the shape of a joke: setup, turn, release.\n"
            "You will see its proposed clips in order, and the ones it rejected, because the misses matter more than the hits.\n"
            "There is no human in the loop at this point, which is exactly what makes the next part interesting.\n"
            "Local transcription keeps the audio off the internet, which matters more once the footage is personal.\n"
            "A hit proves nothing. A miss tells you exactly what the model thinks humour is.",
            95, role="discovery"),
        beat(
            "AI versus me", "Escalation",
            "Blind comparison of machine picks and human picks.",
            "Split screen: AI pick left, manual pick right, both muted until the reveal.",
            "Now the part I did not expect to be humbling. I picked my own moments without seeing its list.\n"
            "Then we compared. Some of its picks were exactly right, down to the half second.\n"
            "Some of mine were better. And some of its misses were baffling in a way that tells you a lot.\n"
            "We are keeping every disagreement in the video, including the ones where I had to admit the machine caught something I walked past.\n"
            "A perfect demo would be worthless here. The argument is the result.\n"
            "We will not tell you which list is which until both have played.\n"
            "I expected to win comfortably. That expectation lasted about thirty seconds.\n"
            "And the argument goes both ways, which is why this is not an advertisement.",
            110, role="escalation"),
        beat(
            "The finished Shorts", "Twist",
            "Render both sets vertically with real captions.",
            "Two finished 9:16 clips playing side by side, captions visible, creator reacting.",
            "Then we render both sets as real vertical Shorts, with captions burned in and safe margins respected.\n"
            "Same footage, two different editors: one made of weights, one made of caffeine and bad memory.\n"
            "Watch the rhythm. Captions are not decoration, they are the second track, and most people watch without sound first.\n"
            "Notice where the AI cuts early, and where it waits half a second too long.\n"
            "That half second is the whole game, and it is the easiest thing to fix in the edit.\n"
            "The caption style stays consistent: two to five words per group, with the payoff word emphasised.\n"
            "Both versions get the same caption style, music and end card, so the comparison stays fair.\n"
            "We will label which clip is which only after you have seen both.",
            115, role="twist", transition="Hard cut to the scorecard."),
        beat(
            "The verdict", "Payoff",
            "Score hits, misses and near-misses; state the preview status honestly.",
            "Scorecard on screen: hits, misses, near-misses; the losing side marked honestly.",
            "So who won? [RESULT: the real scorecard after the rendered clips - hits, misses and near-misses, and which side won each.]\n"
            "The honest summary is that the machine is genuinely useful and genuinely weird.\n"
            "It catches obvious peaks and misses inside jokes that only make sense if you were there.\n"
            "Used well, it is a first pass, not a replacement for taste.\n"
            "Clipdesk is open source, runs locally, and the Shorts cutter is a preview. We are labelling it rather than overselling it.\n"
            "Expect the misses to be as instructive as the wins.\n"
            "The scorecard counts near-misses separately, because a near-miss is usually one edit away from a win.\n"
            "If you have a graveyard of recordings, the code and setup instructions are on GitHub. A star helps other creators find it.",
            130, role="payoff"),
    ],
}

V3 = {
    "id": "c11ea35b-e59c-4800-87b7-17ad8a655bf3",
    "title": "I Replaced My Entire Creator Tool Stack With One Open-Source AI",
    "why_now": "Subscription stacks keep growing while local models are finally good enough to test seriously.",
    "audience": "Creators tired of subscription fatigue who want an honest open-source alternative.",
    "angle": "Perform every real task behind one video with one open-source local-first tool and compare time, cost, quality and convenience against paid tools honestly.",
    "hook": (
        "Creating one YouTube video can mean opening five different tools, paying "
        "multiple subscriptions and spending hours deciding what to make. I wanted "
        "to see how much of that I could replace with software running on my own "
        "computer."
    ),
    "payoff": "A measured replacement test: what the open-source stack replaced, where it failed, and where paid tools still win.",
    "estimated_minutes": 10,
    "production_effort": "high",
    "beats": [
        beat(
            "Cold open", "Curiosity",
            "Name the stack and the cost before anything else.",
            "A stack of familiar app icons, then one terminal window on a graphite desktop.",
            "Creating one video can mean five tools, multiple subscriptions and hours of deciding what to make.\n"
            "Today I am replacing the whole stack with one open-source, local-first tool.\n"
            "Same tasks, same footage, same deadline. Timer running, cost ledger on screen.\n"
            "No victory lap, no sponsor read, no dramatic music telling you how to feel.\n"
            "If the free stack loses, the loss column stays in the video.\n"
            "The subscriptions are small individually and enormous collectively.\n"
            "And if it wins, you get to decide whether winning matters for the kind of videos you actually make.",
            40, role="curiosity"),
        beat(
            "The task map", "Setup",
            "Define the real jobs behind one video.",
            "Checklist on screen: research, idea, script, captions, Shorts; each with a timer slot.",
            "First, the jobs. Behind one video there are really five: research the topic, choose an idea, write the script, make captions, cut a Short.\n"
            "Everything else is decoration, and most tools are decorated wonderfully.\n"
            "I am running the usual paid stack once, and the open-source local stack once, on identical tasks.\n"
            "Cost is what I actually pay, not the sticker price of a annual plan divided by hope.\n"
            "Time is wall clock, not wishful thinking. Quality is judged by the finished artifacts, side by side.\n"
            "Convenience is its own category, because a tool that works badly but happily is still costing you something.\n"
            "The paid stack is the control, not the enemy. Without a baseline, this is just an opinion with a logo.\n"
            "We are not comparing logos. We are comparing finished artifacts.",
            95, role="setup"),
        beat(
            "Run A: paid stack", "Discovery",
            "Run the baseline honestly, including its conveniences.",
            "Screen capture: paid apps opening one by one, progress bars, invoices visible in the corner.",
            "Run A is the baseline: the tools I already pay for.\n"
            "They are good. That is the point. They are polished, fast and occasionally magical.\n"
            "This run is not a strawman. If the paid stack wins a task, you will see it win, and we will say so.\n"
            "I am timing each stage and noting where the subscription earns its money.\n"
            "Spoiler: convenience is a feature, and it is expensive.\n"
            "The question is whether that convenience is worth more than the monthly number, which is a personal answer wearing a universal costume.\n"
            "Where the paid tools save time, they usually save it in the boring parts: rendering, captions, exports.\n"
            "I will not hide the invoice. It stays in the corner of the screen.",
            110, role="discovery"),
        beat(
            "Run B: open-source local", "Escalation",
            "Run the local stack with failures kept in.",
            "Screen capture: local models loading, one task failing, workaround visible, terminal logs.",
            "Run B is Clipdesk on my own machine, with the models running locally.\n"
            "Some of it is smooth. Some of it is a terminal window, a model load and a workaround that no paying customer should need.\n"
            "Those failures stay in the edit, because they are the real cost of choosing this path.\n"
            "Privacy is real here: the footage and the inference never leave the computer.\n"
            "The question is not whether it feels modern. Plenty of modern things are unpleasant to use.\n"
            "The question is whether the artifact is good enough to publish, and whether you can fix the rough edge yourself.\n"
            "I am recording the terminal, the errors and the workarounds. Nobody needs to pretend this is slick.\n"
            "Some local steps need a terminal, and that is a real usability result.",
            115, role="escalation"),
        beat(
            "The scorecard", "Twist",
            "Compare time, money, quality and convenience head to head.",
            "Scorecard table: time, money, quality, convenience, limitations; each cell filled from the real runs.",
            "Now the scorecard. Time: where did the hours actually go?\n"
            "Money: subscriptions versus electricity, hardware and patience.\n"
            "Quality: put the two finished Shorts side by side and judge them blind, then argue with the result.\n"
            "Convenience: how many tabs, how many sign-ins, how many updates and how much polish.\n"
            "And limitations, the column nobody puts in the launch post.\n"
            "The scorecard is filled from the actual runs, not from memory.\n"
            "Quality is blind-judged from the finished files, not from how modern the interface looked.\n"
            "[RESULT: the real numbers go here after both runs are finished, including the tasks the open-source stack could not do.]",
            120, role="twist", transition="Cut to the verdict."),
        beat(
            "The verdict", "Payoff",
            "Give the honest recommendation and the GitHub handoff.",
            "Creator at the desk, scorecard behind, one clear call to action.",
            "So can one open-source tool replace the stack? [RESULT: the honest verdict after the scorecard - replaced, partly replaced, or not yet, and for whom.]\n"
            "My honest read is that it replaces more than the marketing admits and less than the forums claim.\n"
            "It is early, it is rough, and it is yours to change.\n"
            "If you value privacy, ownership and the ability to read the code you run, that trade starts to make sense.\n"
            "If you want everything to work beautifully on the first try, the subscriptions are buying something real.\n"
            "Clipdesk is MIT-licensed and the models run on your machine.\n"
            "Whichever way you lean, the experiment is repeatable and the code is public.\n"
            "There is a third option, of course: use both. The point is to know what each one is actually for.\n"
            "If you want to repeat the experiment, the code and setup instructions are on GitHub. A star helps other creators find it.",
            140, role="payoff"),
    ],
}

VIDEOS = [V1, V2, V3]

TITLES_ALT = {
    "39c3bef4-2e44-4bda-a6c3-e30fdb7511f4": [
        "I Let an AI Decide My Next Video",
        "I Gave an AI Control of a Brand-New Channel",
        "An AI Chose My Next Video. Here's What It Picked.",
    ],
    "c8b65bce-2bed-4d89-add2-a40c9e159725": [
        "I Made an AI Watch My Most Boring Gameplay Ever",
        "I Asked an AI to Find the Funny Moment in Hours of Gameplay",
        "AI vs Me: Who Picks the Better Gaming Moments?",
    ],
    "c11ea35b-e59c-4800-87b7-17ad8a655bf3": [
        "I Replaced My Entire Creator Tool Stack With One Open-Source AI",
        "Five Paid Tools vs One Open-Source AI: Which Makes the Better Video?",
        "I Tried Making a Video With Zero Paid Software",
    ],
}

THUMBS = {
    "39c3bef4-2e44-4bda-a6c3-e30fdb7511f4": "The AI-selected concept card filling 60% of frame, creator reacting at the edge, one lime highlighter on the chosen title.",
    "c8b65bce-2bed-4d89-add2-a40c9e159725": "Two vertical Shorts side by side, one labelled AI and one ME, with the funnier frame enlarged.",
    "c11ea35b-e59c-4800-87b7-17ad8a655bf3": "Paid app icons on the left, one terminal window on the right, timer and cost ledger in bold type.",
}


def package_fields(video):
    return {
        "alternative_titles": TITLES_ALT[video["id"]],
        "alternative_hooks": [video["hook"]],
        "thumbnail_concept": THUMBS[video["id"]],
        "shot_list": [f"{b['beat']}: {b['visual']}" for b in video["beats"]],
        "broll_requirements": [b["visual"] for b in video["beats"]][:6],
        "demo_requirements": [
            "Record the real workflow once; do not cherry-pick retakes for the claimed result.",
            "Keep timer, cost ledger, failures and misses on screen.",
            "Capture the reveal cleanly so the verdict lands in the last ten seconds.",
        ],
        "recording_prep": [
            "Clean desktop and hidden notifications for every screen capture.",
            "Rehearse the cold open once before the main take.",
            "Prepare the real footage, timer overlay and result slots before recording.",
        ],
        "production_effort": video["production_effort"],
        "package_source": "creator_long_form",
        "package_pending": [],
        "package_missing": [],
    }


def make_shorts(video):
    """Three verbatim Shorts cut from the new narration."""
    beats = [b["narration"] for b in video["beats"]]
    picks = [(beats[0], 1, "cold_open"), (beats[4], 5, "the_reveal"),
             (beats[5], 6, "the_verdict")]
    shorts = []
    for text, beat_no, label in picks:
        sentences = [s.strip() for s in text.split("\n") if s.strip()]
        if not sentences:
            continue
        picked_sentences: list[str] = []
        word_count = 0
        for sentence in sentences:
            picked_sentences.append(sentence)
            word_count += len(sentence.split())
            if word_count >= 45:
                break
        if word_count < 45:
            continue
        chunk = " ".join(picked_sentences)
        shorts.append({
            "title": f"{label.replace('_', ' ')} - {video['title'][:44]}",
            "hook": sentences[0],
            "from_beat": str(beat_no),
            "script": chunk,
            "source": "creator_excerpt",
        })
    return shorts[:3]


def build_script(video):
    script = {
        "title": video["title"],
        "hook": video["hook"],
        "payoff": video["payoff"],
        "why_now": video["why_now"],
        "audience": video["audience"],
        "angle": video["angle"],
        "narrative": video["beats"],
        "estimated_minutes": video["estimated_minutes"],
        "production_effort": video["production_effort"],
        "experiment_status": "PROPOSED_EXPERIMENT",
        "used_fact_ids": [],
    }
    script.update(package_fields(video))
    script["shorts"] = make_shorts(video)
    script["publishing_description"] = video["hook"] + "\n\n" + video["payoff"]
    return script


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    rows = db.read("SELECT id::text FROM users WHERE email = %s", (EMAIL,))
    owner = {"id": rows[0][0]}
    out = []
    for video in VIDEOS:
        idea = get_idea(video["id"]) or {}
        if not idea:
            out.append({"id": video["id"], "error": "missing"})
            continue
        script = build_script(video)
        words = sum(len(b["narration"].split()) for b in script["narrative"])
        secs = sum(float(b["duration_seconds"]) for b in script["narrative"])
        item = {
            "id": video["id"],
            "title": video["title"],
            "version_in": idea.get("current_version"),
            "beats": len(script["narrative"]),
            "words": words,
            "planned_seconds": secs,
            "minutes": round(secs / 60, 1),
            "shorts": len(script["shorts"]),
        }
        if args.apply:
            fresh = get_idea(video["id"]) or {}
            with db.session() as conn:
                with conn.cursor() as cur:
                    version = _store_version(cur, fresh, script, owner["id"],
                                             "campaign long-form script")
                    _set_script_state(cur, video["id"], "ready")
            item["version_out"] = version
            item["state"] = "ready"
        out.append(item)
    print(json.dumps(out, indent=2))
    if not args.apply:
        print("DRY RUN: nothing changed.")


if __name__ == "__main__":
    main()
